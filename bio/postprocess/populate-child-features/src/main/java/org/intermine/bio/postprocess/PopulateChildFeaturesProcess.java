package org.intermine.bio.postprocess;

/*
 * Copyright (C) 2002-2022 FlyMine
 *
 * This code may be freely distributed and modified under the
 * terms of the GNU Lesser General Public Licence.  This should
 * be distributed with the code.  See the LICENSE file for more
 * information or http://www.gnu.org/copyleft/lesser.html.
 *
 */

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.apache.log4j.Logger;
import org.intermine.metadata.ClassDescriptor;
import org.intermine.metadata.CollectionDescriptor;
import org.intermine.metadata.ConstraintOp;
import org.intermine.metadata.FieldDescriptor;
import org.intermine.metadata.Model;
import org.intermine.metadata.TypeUtil;
import org.intermine.model.InterMineObject;
import org.intermine.model.bio.OntologyTerm;
import org.intermine.model.bio.SOTerm;
import org.intermine.objectstore.ObjectStore;
import org.intermine.objectstore.query.BagConstraint;
import org.intermine.objectstore.query.ConstraintSet;
import org.intermine.objectstore.query.ContainsConstraint;
import org.intermine.objectstore.query.Query;
import org.intermine.objectstore.query.QueryClass;
import org.intermine.objectstore.query.QueryCollectionReference;
import org.intermine.objectstore.query.QueryField;
import org.intermine.objectstore.query.QueryObjectReference;
import org.intermine.objectstore.query.Results;
import org.intermine.objectstore.query.ResultsRow;

import org.intermine.postprocess.PostProcessor;
import org.intermine.objectstore.ObjectStoreException;
import org.intermine.objectstore.ObjectStoreWriter;


/**
 * Populate the SequenceFeature.childFeatures() collection for: Gene, Transcript, Exon
 * Only used for JBrowse
 *
 * @author Julie Sullivan
 */
public class PopulateChildFeaturesProcess extends PostProcessor
{

    private static final Logger LOG = Logger.getLogger(PopulateChildFeaturesProcess.class);
    private Model model;
    private static final String TARGET_COLLECTION = "childFeatures";
    private static final int PARENT_BATCH_SIZE = 1000;
    private Map<String, Set<CollectionHolder>> parentToChildren
            = new HashMap<String, Set<CollectionHolder>>();


    /**
     * Create a new instance
     *
     * @param osw object store writer
     */
    public PopulateChildFeaturesProcess(ObjectStoreWriter osw) {
        super(osw);
    }

    /**
     * {@inheritDoc}
     * <br/>
     * Populate childFeatures from the collections selected by the sequence ontology.
     * @throws ObjectStoreException if the objectstore throws an exception
     */
    public void postProcess()
            throws ObjectStoreException {

        model = Model.getInstanceByName("genomic");
        parentToChildren.clear();

        Map<String, SOTerm> soTerms = populateSOTermMap(osw.getObjectStore());
        Query q = getAllParents();
        Results res = osw.getObjectStore().execute(q);
        Iterator<Object> resIter = res.iterator();
        osw.beginTransaction();
        int parentCount = 0;
        int childCount = 0;
        Class<?> featureClass = model.getClassDescriptorByName("SequenceFeature").getType();

        while (resIter.hasNext()) {
            List<ResultsRow<InterMineObject>> batch = new ArrayList<>();
            while (resIter.hasNext() && batch.size() < PARENT_BATCH_SIZE) {
                batch.add((ResultsRow<InterMineObject>) resIter.next());
            }
            Map<Integer, Set<Integer>> children = getChildFeatures(soTerms, batch);
            for (Map.Entry<Integer, Set<Integer>> entry : children.entrySet()) {
                for (Integer childId : entry.getValue()) {
                    osw.addToCollection(entry.getKey(), featureClass, TARGET_COLLECTION, childId);
                }
                parentCount++;
                childCount += entry.getValue().size();
            }
        }
        osw.commitTransaction();
        LOG.info("Stored " + childCount + " child features for " + parentCount
                + " parent features. ");
    }

    private Map<Integer, Set<Integer>> getChildFeatures(Map<String, SOTerm> soTerms,
            List<ResultsRow<InterMineObject>> batch) {
        Map<CollectionDescriptor, Set<Integer>> parentsByCollection = new HashMap<>();
        for (ResultsRow<InterMineObject> row : batch) {
            InterMineObject parent = row.get(0);
            String termName = ((SOTerm) row.get(1)).getName();
            if (!parentToChildren.containsKey(termName)) {
                populateParentChildMap(soTerms, termName);
            }
            Set<CollectionDescriptor> collections = getChildCollections(parent, termName);
            for (CollectionDescriptor collection : collections) {
                parentsByCollection.computeIfAbsent(collection, key -> new HashSet<>())
                    .add(parent.getId());
            }
        }
        Map<Integer, Set<Integer>> children = new HashMap<>();
        for (Map.Entry<CollectionDescriptor, Set<Integer>> entry : parentsByCollection.entrySet()) {
            Results rows = osw.getObjectStore().execute(getCollectionQuery(
                entry.getKey(), entry.getValue()));
            for (Object result : rows) {
                ResultsRow<?> row = (ResultsRow<?>) result;
                children.computeIfAbsent((Integer) row.get(0), key -> new HashSet<>())
                    .add((Integer) row.get(1));
            }
        }
        return children;
    }

    private Set<CollectionDescriptor> getChildCollections(InterMineObject parent, String termName) {
        Map<String, FieldDescriptor> fields = model.getFieldDescriptorsForClass(parent.getClass());
        Set<CollectionDescriptor> collections = new HashSet<>();
        for (CollectionHolder holder : parentToChildren.get(termName)) {
            FieldDescriptor field = fields.get(holder.getCollectionName());
            if (!(field instanceof CollectionDescriptor)) {
                LOG.error("couldn't set relationship between " + termName + " and "
                    + holder.getClassName());
                return Collections.emptySet();
            }
            collections.add((CollectionDescriptor) field);
        }
        return collections;
    }

    private Query getCollectionQuery(CollectionDescriptor collection, Set<Integer> parentIds) {
        Query query = new Query();
        query.setDistinct(false);
        QueryClass parent = new QueryClass(collection.getClassDescriptor().getType());
        QueryClass child = new QueryClass(collection.getReferencedClassDescriptor().getType());
        query.addFrom(parent);
        query.addFrom(child);
        QueryField parentId = new QueryField(parent, "id");
        query.addToSelect(parentId);
        query.addToSelect(new QueryField(child, "id"));
        ConstraintSet constraints = new ConstraintSet(ConstraintOp.AND);
        constraints.addConstraint(new BagConstraint(parentId, ConstraintOp.IN, parentIds));
        constraints.addConstraint(new ContainsConstraint(new QueryCollectionReference(parent,
            collection.getName()), ConstraintOp.CONTAINS, child));
        query.setConstraint(constraints);
        return query;
    }

    private void populateParentChildMap(Map<String, SOTerm> soTerms, String parentSOTermName) {
        Set<CollectionHolder> children = new HashSet<CollectionHolder>();
        parentToChildren.put(parentSOTermName, children);
        String parentClsName = TypeUtil.javaiseClassName(parentSOTermName);
        ClassDescriptor cd = model.getClassDescriptorByName(parentClsName);
        if (cd == null) {
            LOG.error("couldn't find class in model:" + parentClsName);
            return;
        }
        Class<?> parentClass = cd.getType();

        // all intermine collections for gene
        Map<String, Class<?>> childCollections = model.getCollectionsForClass(parentClass);

        // for each collection, see if this is a child class
        for (Map.Entry<String, Class<?>> entry : childCollections.entrySet()) {

            String childCollectionName = entry.getKey();
            String childClassName = entry.getValue().getSimpleName();

            // TODO use same method as in the oboparser
            // is this a child collection? e.g. transcript
            SOTerm childSOTerm = null;

            childSOTerm = lookUpChild(soTerms, childClassName);
            if (childSOTerm == null) {
                // for testing
                continue;
            }
            LOG.debug("CHILD CLASS " + childClassName + " (" + childSOTerm.getName() + ") :"
                    + childCollectionName);

            // is gene in transcript parents collection
            // exon.parents() contains transcript, but we need to match on mRNA which is a
            // subclass of transcript

            // loop through all parents
            for (OntologyTerm parent : childSOTerm.getParents()) {
                if (parent.getName().equals(parentSOTermName)) {
                    CollectionHolder h = new CollectionHolder(childClassName, childCollectionName);
                    children.add(h);
                }
            }
            // check for superclasses too
            ClassDescriptor parentClassDescr = model.getClassDescriptorByName(parentClsName);
            Set<String> parentInterMineClassNames = parentClassDescr.getSuperclassNames();

            for (String superParent : parentInterMineClassNames) {
                if (!"SequenceFeature".equalsIgnoreCase(superParent)) {
                    CollectionHolder h = new CollectionHolder(childClassName, childCollectionName);
                    children.add(h);
                }
            }
        }
        if (children.size() > 0) {
            LOG.info("Adding " + children.size() + " children to parent class "
                    + parentSOTermName);
        }
    }

    /**
     * @param soTerms  the map of SO terms (name, SOterm)
     * @param childClassName the name of the class
     * @return the SO term object
     *
     * TODO: add utility for the translation className -> so_term
     */
    private SOTerm lookUpChild(Map<String, SOTerm> soTerms,
                               String childClassName) {
        // some specific translations
        if (childClassName.contentEquals("CDS")) {
            return soTerms.get(childClassName);
        }
//        if (childClassName.contentEquals("MiRNA")) {
//            return soTerms.get("miRNA");
//        }
        if (childClassName.contentEquals("PseudogenicTranscript")) {
            return soTerms.get("pseudogenic_transcript");
        }
        if (childClassName.contentEquals("PseudogenicExon")) {
            return soTerms.get("pseudogenic_exon");
        }
        if (childClassName.contentEquals("TransposableElement")) {
            return soTerms.get("transposable_element");
        }
        if (childClassName.contentEquals("TransposonFragment")) {
            return soTerms.get("transposon_fragment");
        }
        if (childClassName.contentEquals("FivePrimeUTR")) {
            return soTerms.get("five_prime_UTR");
        }
        if (childClassName.contentEquals("ThreePrimeUTR")) {
            return soTerms.get("three_prime_UTR");
        }
        // don't bother
        if (childClassName.contentEquals("Probe")) {
            return null;
        }
        if (childClassName.contentEquals("Allele")) {
            return null;
        }
        if (childClassName.contentEquals("Genotype")) {
            return null;
        }
        if (childClassName.contentEquals("Intron")) {
            return null;
        }
        // deafult
        return soTerms.get(childClassName.toLowerCase());
    }

    /**
     * @param os object store
     * @return map of name to so term
     * @throws ObjectStoreException if something goes wrong
     */
    protected Map<String, SOTerm> populateSOTermMap(ObjectStore os) throws ObjectStoreException {
        Map<String, SOTerm> soTerms = new HashMap<String, SOTerm>();
        Query q = new Query();
        q.setDistinct(false);

        QueryClass qcSOTerm = new QueryClass(SOTerm.class);
        q.addToSelect(qcSOTerm);
        q.addFrom(qcSOTerm);
        q.addToOrderBy(qcSOTerm);

        Results res = os.execute(q);
        Iterator it = res.iterator();
        while (it.hasNext()) {
            ResultsRow<InterMineObject> rr = (ResultsRow<InterMineObject>) it.next();
            SOTerm soTerm = (SOTerm) rr.get(0);
            soTerms.put(soTerm.getName(), soTerm);
            LOG.debug("Added SO term: " + soTerm.getName());
        }
        return soTerms;
    }

    /**
     * @return query to get all parent so terms
     */
    protected Query getAllParents() {
        Query q = new Query();
        q.setDistinct(false);

        QueryClass qcFeature =
                new QueryClass(model.getClassDescriptorByName("SequenceFeature").getType());

        q.addToSelect(qcFeature);
        q.addFrom(qcFeature);

        QueryClass qcSOTerm = new QueryClass(OntologyTerm.class);
        q.addToSelect(qcSOTerm);
        q.addFrom(qcSOTerm);
        q.addToOrderBy(qcSOTerm);

        ConstraintSet cs = new ConstraintSet(ConstraintOp.AND);

        QueryObjectReference ref1 = new QueryObjectReference(qcFeature, "sequenceOntologyTerm");
        cs.addConstraint(new ContainsConstraint(ref1, ConstraintOp.CONTAINS, qcSOTerm));

        // Set the constraint of the query
        q.setConstraint(cs);

        return q;
    }

    // holds the class name, e.g. transcript and the collection name, e.g. transcripts.
    // might not be necessary for most collections but matters for MRNAs, etc.
    private class CollectionHolder
    {
        private String className;
        private String collectionName;

        protected CollectionHolder(String className, String collectionName) {
            this.className = className;
            this.collectionName = collectionName;
        }

        protected String getClassName() {
            return className;
        }

        protected String getCollectionName() {
            return collectionName;
        }
    }
}
